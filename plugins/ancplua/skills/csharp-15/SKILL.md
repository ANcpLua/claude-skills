---
name: csharp-15
description: "Use when writing, reviewing or fixing C# 15 code on .NET 11 (net11.0, SDK 11.0.100): union types, closed class hierarchies, runtime async, collection expression arguments with(...), extension indexers, labeled break/continue, the memory-safety preview with unsafe(expr) and requires-unsafe members, and [ExtendedLayout]. Also when a build fails with a CS9xxx diagnostic from one of these features, when choosing LangVersion or Features flags, when targeting net10.0 with LangVersion 15, or when a Roslyn analyzer or generator reads union, closed or memory-safety syntax. For designing a union, adding a case, matching, null handling or JSON serialization of unions and closed hierarchies, use csharp-union-types."
---

# C# 15 as Rider 2026.3 lists it (.NET 11 SDK)

This syntax postdates most training data, and preview-era blog posts disagree with
what shipped. Write it from this file, not from memory. Every `csharp` block below is
a complete file-based program checked on SDK 11.0.100 (macOS arm64, Rider 2026.3.0.1).
A block ending in `// Output:` built with zero warnings and printed exactly that. A
block ending in `// Errors:` failed to build with exactly those diagnostic IDs.

## Check the examples (the harness)

Run the verifier from the directory containing this skill file.

```bash
python3 verify.py
```

The verifier uses `dotnet project convert` to build each file-based example as a
temporary project with its file directives. It removes the project and build outputs
when the checks finish. An `// Output:` example must have no warnings, and its
`dotnet run --no-build` stdout must match. An
`// Errors:` example must fail with exactly the listed IDs. Pass names to check a
subset (`verify.py union.cs closed.cs`). The Roslyn examples restore a NuGet package,
so they need network access. To try new syntax, add a block with a `// file:` first
line and one of the two tails, run the harness, then keep or delete it.
For a quick one-off: write `x.cs` and run `dotnet run x.cs`; `#:property Name=Value`
lines at the top replace csproj properties.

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

## Unions

A `union` holds exactly one of its case types, which need no common base. Each case
converts implicitly to the union. A switch expression over all cases is exhaustive, but
a default union holds null and throws `SwitchExpressionException` at run time unless a
`null` arm handles it. The compiler warns (`CS8655`) only when the contents might be
null. Add a `null` arm whenever a default can reach the switch, and prefer it to `_` or
`var`, which would also swallow a case type added later. When adding a case, inspect
the consuming switches and any JSON classifier. Load **csharp-union-types** for its
checked examples of exhaustive matches, tagged JSON, result composition, Roslyn API
queries and polyfills.

| Situation | Null handling | Microsoft Learn example |
| --- | --- | --- |
| No default can reach the switch | no `null` arm | `PatternMatching` |
| A default can reach it and "not set" is valid | `null => value` | `NullHandling`, `Pet.Name`, tutorial `Result<T>` |
| `U?` input or a nullable case type | `null` arm, else `CS8655` | `Pet?`, `NullablePet(Cat?, Dog, Bird)` |
| A default is a bug | `null => throw ...` | `Length.TotalMeters` (uses `_ =>`; `null =>` keeps `CS8509`) |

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

## Runtime async

Same `async`/`await` syntax. With the flag, the compiler emits no state machine and the
runtime suspends and resumes the method, which gives shorter live call stacks.

```csharp
// file: runtime-async.cs
#:property Features=runtime-async=on
using System.Reflection;
using System.Runtime.CompilerServices;

Console.WriteLine(await Twice(21));

// Without the flag this program contains 2 compiler-generated state machines.
int machines = typeof(Program).GetNestedTypes(BindingFlags.NonPublic)
    .Count(t => typeof(IAsyncStateMachine).IsAssignableFrom(t));
Console.WriteLine($"state machines: {machines}");

static async Task<int> Twice(int x)
{
    await Task.Yield();
    return x * 2;
}
// Output:
// 42
// state machines: 0
```

To opt one method back into state-machine generation while `runtime-async=on` is enabled,
annotate it with `[System.Runtime.CompilerServices.RuntimeAsyncMethodGeneration(false)]`.
The reference pack of .NET 11.0.1 (`Microsoft.NETCore.App.Ref`) does not ship that
attribute, so declare it yourself as an internal class in `System.Runtime.CompilerServices`;
Roslyn matches it by name (checked 2026-12-11 on SDK `11.0.101`):

```csharp
// file: runtime-async-opt-out.cs
#:property Features=runtime-async=on
#:property PublishAot=false
using System.Reflection;
using System.Runtime.CompilerServices;

Console.WriteLine($"results: {await Samples.RuntimeAsync()}, {await Samples.StateMachine()}");
Inspect(nameof(Samples.RuntimeAsync));
Inspect(nameof(Samples.StateMachine));
int machines = typeof(Samples).GetNestedTypes(BindingFlags.NonPublic)
    .Count(t => typeof(IAsyncStateMachine).IsAssignableFrom(t));
Console.WriteLine($"state machines: {machines}");
return;

static void Inspect(string name)
{
    var method = typeof(Samples).GetMethod(name, BindingFlags.Static | BindingFlags.Public)!;
    bool asyncFlag = ((int)method.MethodImplementationFlags & 0x2000) != 0;
    bool stateMachine = method.GetCustomAttribute<AsyncStateMachineAttribute>() is not null;
    Console.WriteLine($"{name}: asyncFlag={asyncFlag} stateMachine={stateMachine}");
}

public static class Samples
{
    public static async Task<int> RuntimeAsync()
    {
        await Task.Yield();
        return 1;
    }

    [RuntimeAsyncMethodGeneration(false)]
    public static async Task<int> StateMachine()
    {
        await Task.Yield();
        return 2;
    }
}

namespace System.Runtime.CompilerServices
{
    // Not in Microsoft.NETCore.App.Ref 11.0.1; Roslyn matches the attribute by name.
    [AttributeUsage(AttributeTargets.Method, Inherited = false)]
    internal sealed class RuntimeAsyncMethodGenerationAttribute(bool runtimeAsync) : Attribute
    {
        public bool RuntimeAsync { get; } = runtimeAsync;
    }
}
// Output:
// results: 1, 2
// RuntimeAsync: asyncFlag=True stateMachine=False
// StateMachine: asyncFlag=False stateMachine=True
// state machines: 1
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

## Memory-safety redesign (preview)

`unsafe` now marks the operations that touch memory, not the pointer types. The
preview has two steps.

**Step 1: relaxations** (`LangVersion=preview`; `AllowUnsafeBlocks` only for an unsafe
context, see the table above). Declaring pointers, `&x`, `fixed`, `stackalloc` to a pointer
and `sizeof` need no unsafe context.
`unsafe(expr)` is an unsafe context for one expression, which works where a block
can't go, such as a field initializer. Dereferencing (`*p`, `p->m`, `p[i]`) and
function-pointer calls still need an unsafe context (`CS9360`). So does calling a
member that has a pointer in its signature (`CS9363`). Nothing else is enforced yet.

**Step 2: enforcement** (add the `updated-memory-safety-rules` feature). `unsafe` on a
member makes it *requires-unsafe*: callers need an unsafe context (`CS9362`), and the
member's own body is no longer one (`CS9360`). Every field of an explicit-layout or
extended-layout type must be marked `safe` or `unsafe` (`CS9392`), and every `extern`
method (such as a `[DllImport]` declaration) must be marked `safe` or `unsafe` (`CS9389`,
where `unsafe` maps to `[RequiresUnsafe]`). Write the caller's obligations in a `<safety>`
doc tag; the compiler does not require it.

The full example uses both steps:

```csharp
// file: memory-safety.cs
#:property LangVersion=preview
#:property AllowUnsafeBlocks=true
#:property Features=$(Features);updated-memory-safety-rules
using System.Runtime.InteropServices;

nint memory = Marshal.AllocHGlobal(3);
try
{
    unsafe
    {
        // SAFETY: memory holds 3 bytes and offset 1 is inside them.
        Marshal.Copy(new byte[] { 10, 20, 30 }, 0, memory, 3);
        Console.WriteLine(Reader.ReadByte(memory, 1));
    }
}
finally
{
    unsafe { Marshal.FreeHGlobal(memory); }
}

int number = 42;
int* pointer = &number;
Console.WriteLine(unsafe(*pointer) + sizeof(nint));
Console.WriteLine(Header.Signature);

var bits = new Bits { f = 1.0f };
Console.WriteLine($"0x{bits.i:X8}");

static class Reader
{
    /// <summary>Reads one byte from unmanaged memory.</summary>
    /// <safety>
    /// <paramref name="ptr"/> must point to a live allocation that contains <paramref name="ofs"/>.
    /// </safety>
    public static unsafe byte ReadByte(nint ptr, int ofs)
    {
        byte* address = (byte*)ptr;
        unsafe
        {
            return address[ofs];
        }
    }
}

class Header
{
    public static readonly int Signature = unsafe(Read());

    static unsafe int Read()
    {
        int raw = 0x1234;
        int* p = &raw;
        unsafe
        {
            return *p;
        }
    }
}

[StructLayout(LayoutKind.Explicit)]
struct Bits
{
    [FieldOffset(0)] public safe int i;
    [FieldOffset(0)] public safe float f;
}
// Output:
// 20
// 50
// 4660
// 0x3F800000
```

The same code builds under step 1 and fails under step 2:

```csharp
// file: memory-safety-step1.cs
#:property LangVersion=preview
#:property AllowUnsafeBlocks=true
int number = 42;
int* pointer = &number;
Console.WriteLine(unsafe(*pointer));
Console.WriteLine(Reader.One());

static class Reader
{
    public static unsafe int One()
    {
        int x = 1;
        int* p = &x;
        return *p;
    }
}
// Output:
// 42
// 1
```

```csharp
// file: memory-safety-step2.cs
#:property LangVersion=preview
#:property AllowUnsafeBlocks=true
#:property Features=$(Features);updated-memory-safety-rules
int number = 42;
int* pointer = &number;
Console.WriteLine(unsafe(*pointer));
Console.WriteLine(Reader.One());

static class Reader
{
    public static unsafe int One()
    {
        int x = 1;
        int* p = &x;
        return *p;
    }
}
// Errors:
// CS9360
// CS9362
```

A layout field without `safe` or `unsafe` hides the other step-2 errors. This file also
calls a requires-unsafe member outside an unsafe context, but only `CS9392` appears
until the field is marked:

```csharp
// file: layout-fields.cs
#:property LangVersion=preview
#:property AllowUnsafeBlocks=true
#:property Features=$(Features);updated-memory-safety-rules
using System.Runtime.InteropServices;

Console.WriteLine(Reader.One());

static class Reader
{
    public static unsafe int One() => 1;
}

[StructLayout(LayoutKind.Explicit)]
struct Bits
{
    [FieldOffset(0)] public int i;
    [FieldOffset(0)] public safe float f;
}
// Errors:
// CS9392
```

An `extern` method without `safe` or `unsafe` under step 2 fails with `CS9389`:

```csharp
// file: memory-safety-extern.cs
#:property LangVersion=preview
#:property AllowUnsafeBlocks=true
#:property Features=$(Features);updated-memory-safety-rules
using System.Runtime.InteropServices;

return;

public static class Native
{
    [DllImport("lib")] public static extern int Unmarked();
    [DllImport("lib")] public static unsafe extern int MarkedUnsafe();
    [DllImport("lib")] public static safe extern int MarkedSafe();
}
// Errors:
// CS9389
```

## Extended layout attribute

`[ExtendedLayout]` asks the runtime for a C-compatible layout that it computes per
generic instantiation. Use `ExtendedLayoutKind.CStruct` for C structs and
`ExtendedLayoutKind.CUnion` to put every field at offset 0.

```csharp
// file: extended-layout.cs
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;

Console.WriteLine($"{Unsafe.SizeOf<Example<byte>>()} {Unsafe.SizeOf<Example<long>>()}");

var bits = new Bits { f = 1.0f };
Console.WriteLine($"{Unsafe.SizeOf<Bits>()} 0x{bits.i:X8}");

[ExtendedLayout(ExtendedLayoutKind.CStruct)]
public struct Example<T> where T : unmanaged
{
    public byte header;
    public T value;
    public int flags;
}

[ExtendedLayout(ExtendedLayoutKind.CUnion)]
public struct Bits
{
    public int i;
    public float f;
}
// Output:
// 8 24
// 4 0x3F800000
```

`[ExtendedLayout]` types compile cleanly even when the runtime cannot lay them out, then
throw `TypeLoadException` on first use. On `.NET 11.0.1` (SDK `11.0.101`, checked
2026-12-11), `CStruct` and `CUnion` both throw for reference-type fields, and `CStruct`
also throws for nested `LayoutKind.Auto` structs (including `DateTime`, with no references)
and for `[ExtendedLayout] ref struct` declarations (even with only an `int`). Nested
`Sequential` (`Guid`) and `Explicit` (`decimal`) unmanaged structs load cleanly:

```csharp
// file: extended-layout-limits.cs
#:property PublishAot=false
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;

foreach (var name in new[]
{
    "CStructWithString", "CUnionWithString", "CStructWithAuto",
    "CStructWithDateTime", "CStructRefOnlyInt", "CStructWithGuid", "CStructWithDecimal"
})
{
    try
    {
        var type = typeof(Program).Assembly.GetType(name, throwOnError: true)!;
        Console.WriteLine($"{name}: {RuntimeHelpers.SizeOf(type.TypeHandle)}B");
    }
    catch (TypeLoadException)
    {
        Console.WriteLine($"{name}: TypeLoadException");
    }
}
return;

[StructLayout(LayoutKind.Auto)]
public struct AutoPair { public int A; public long B; }

[ExtendedLayout(ExtendedLayoutKind.CStruct)]
public struct CStructWithString { public string? S; }

[ExtendedLayout(ExtendedLayoutKind.CUnion)]
public struct CUnionWithString { public string? S; public int I; }

[ExtendedLayout(ExtendedLayoutKind.CStruct)]
public struct CStructWithAuto { public AutoPair P; }

[ExtendedLayout(ExtendedLayoutKind.CStruct)]
public struct CStructWithDateTime { public DateTime T; }

[ExtendedLayout(ExtendedLayoutKind.CStruct)]
public ref struct CStructRefOnlyInt { public int X; }

[ExtendedLayout(ExtendedLayoutKind.CStruct)]
public struct CStructWithGuid { public Guid G; }

[ExtendedLayout(ExtendedLayoutKind.CStruct)]
public struct CStructWithDecimal { public decimal M; }
// Output:
// CStructWithString: TypeLoadException
// CUnionWithString: TypeLoadException
// CStructWithAuto: TypeLoadException
// CStructWithDateTime: TypeLoadException
// CStructRefOnlyInt: TypeLoadException
// CStructWithGuid: 16B
// CStructWithDecimal: 16B
```

## Analyzer and tooling work (Roslyn 5.12.0)

SDK 11.0.100 compiles with Roslyn `5.12.0-1.26529.118` (`#error version` prints it).
The `Microsoft.CodeAnalysis.CSharp` 5.12.0 NuGet package, released 2026-11-13, has the
same API. Reference 5.12.0 or later in analyzers, generators and tests.

- **Stable:** `ITypeSymbol.IsUnion`, `UnionCaseTypes`, `IsClosed`,
  `GetClosedDerivedTypeInfo(CancellationToken)` (`ClosedDerivedTypes`, `IsComplete`; it
  lists direct children only), `Conversion.IsUnion`, `UnionDeclarationSyntax`,
  `WithElementSyntax`, `SyntaxKind.UnionKeyword`, `ClosedKeyword`, `WithElement`,
  `LanguageVersion.CSharp15`.
- **Experimental, `RSEXPERIMENTAL006`:** `UnsafeExpressionSyntax`,
  `SyntaxKind.UnsafeExpression`, `SyntaxKind.SafeKeyword`, `ISymbol.RequiresUnsafeContext`,
  `CSharpCompilationOptions.MemorySafetyRulesVersion` and `WithMemorySafetyRulesVersion`,
  `IModuleSymbol.MemorySafetyRulesVersion`, and the `VisitUnsafeExpression` visitors. Each
  use is a build error until you suppress the ID. To learn which rules a compilation uses,
  read `compilation.SourceModule.MemorySafetyRulesVersion`: with the
  `updated-memory-safety-rules` feature flag it reports `Version2`, while
  `CSharpCompilationOptions.MemorySafetyRulesVersion` still reports `Version1` (csc's
  command-line parser, 2026-11-28).
- **`ISwitchExpressionOperation.IsExhaustive`** is true only when every input, null
  included, has an arm. A switch that covers every case of a closed hierarchy or a
  union but has no `null` arm reports false, so the property can't tell you whether a
  case is missing. Use `CS8509` for that.
- **Memory-safety metadata lives in reference assemblies, not implementation assemblies**
  (checked 2026-12-11 on SDK `11.0.101`, `.NET 11.0.1`, Roslyn `5.12.0`). A compilation
  built from `TRUSTED_PLATFORM_ASSEMBLIES` loads `System.Private.CoreLib`, which reports
  `MemorySafetyRulesVersion=Version1` and `RequiresUnsafeContext=False` on `Marshal.Copy`
  and `Marshal.FreeHGlobal`. Load `packs/Microsoft.NETCore.App.Ref/11.0.*/ref/net11.0`
  in analyzer tests that inspect BCL memory-safety metadata (`Version2` and `True`).
- **`GetClosedDerivedTypeInfo` on a generic closed base** depends on the type arguments.
  With `closed class Root<T>`, `Marked<T> : Root<T>` and `Extra<T> : Root<List<T>>`, open
  `Root<T>` reports `IsComplete=False` with only `Marked<T>`, while `Root<int>` (`Marked`)
  and `Root<List<int>>` (`Marked`, `Extra`) report `IsComplete=True`.
- **A type can be closed and a union at once:** a `[Union] closed class` reports
  `IsClosed` and `IsUnion`, and its `UnionCaseTypes` can contain the type itself. Track
  visited types when an analyzer walks union cases or closed subtypes recursively.
- **Emitted metadata loses what source symbols show.** From an emitted assembly (also a
  reference assembly from `EmitOptions(metadataOnly: true, includePrivateMembers: false)`),
  a union's `<Value>k__BackingField` has `AssociatedSymbol == null`, and the getter of a
  `partial` auto-property carries no `[CompilerGenerated]`, so it reads like a computed
  getter (`get => field ?? 0`); the same property declared without `partial` keeps the
  attribute. A `CompilationReference` still has `DeclaringSyntaxReferences`, so test
  metadata-reading analyzer code against `MetadataReference.CreateFromImage(...)` too.

```csharp
// file: roslyn-api.cs
#:package Microsoft.CodeAnalysis.CSharp@5.12.0
#:property PublishAot=false
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.Operations;

const string source = """
    public closed record Gate;
    public record Shut : Gate;
    public record Open(float Percent) : Gate;
    public record Ajar(float Percent) : Open(Percent);
    public record A;
    public record B;
    public union AB(A, B);
    public static class Use
    {
        public static int Closed(Gate g) => g switch { Shut => 0, Open => 1 };
        public static int ClosedWithNull(Gate g) => g switch { Shut => 0, Open => 1, null => 2 };
        public static int Union(AB u) => u switch { A => 0, B => 1 };
        public static int UnionWithNull(AB u) => u switch { A => 0, B => 1, null => 2 };
        public static System.Collections.Generic.List<int> List() => [with(capacity: 4), 1];
    }
    """;

var references = ((string)AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES")!)
    .Split(Path.PathSeparator)
    .Select(path => MetadataReference.CreateFromFile(path));
var tree = CSharpSyntaxTree.ParseText(source, new CSharpParseOptions(LanguageVersion.CSharp15));
var compilation = CSharpCompilation.Create("demo", [tree], references,
    new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
Console.WriteLine($"diagnostics: {compilation.GetDiagnostics().Length}");

var gate = compilation.GetTypeByMetadataName("Gate")!;
var derived = gate.GetClosedDerivedTypeInfo(CancellationToken.None);
Console.WriteLine($"Gate IsClosed={gate.IsClosed} derived={string.Join(",", derived.ClosedDerivedTypes.Select(t => t.Name))} complete={derived.IsComplete}");

var ab = compilation.GetTypeByMetadataName("AB")!;
Console.WriteLine($"AB IsUnion={ab.IsUnion} cases={string.Join(",", ab.UnionCaseTypes.Select(t => t.Name))}");

var root = tree.GetRoot();
Console.WriteLine($"UnionDeclarationSyntax={root.DescendantNodes().OfType<UnionDeclarationSyntax>().Count()} WithElementSyntax={root.DescendantNodes().OfType<WithElementSyntax>().Count()}");

var model = compilation.GetSemanticModel(tree);
foreach (var node in root.DescendantNodes().OfType<SwitchExpressionSyntax>())
{
    var operation = (ISwitchExpressionOperation)model.GetOperation(node)!;
    var method = node.Ancestors().OfType<MethodDeclarationSyntax>().First().Identifier.Text;
    Console.WriteLine($"{method}: IsExhaustive={operation.IsExhaustive}");
}

#pragma warning disable RSEXPERIMENTAL006 // unsafe(expr) syntax is still experimental
var preview = CSharpSyntaxTree.ParseText("class C { int F = unsafe(1); }", new CSharpParseOptions(LanguageVersion.Preview));
Console.WriteLine($"UnsafeExpressionSyntax={preview.GetRoot().DescendantNodes().OfType<UnsafeExpressionSyntax>().Count()}");
#pragma warning restore RSEXPERIMENTAL006
// Output:
// diagnostics: 0
// Gate IsClosed=True derived=Shut,Open complete=True
// AB IsUnion=True cases=A,B
// UnionDeclarationSyntax=1 WithElementSyntax=1
// Closed: IsExhaustive=False
// ClosedWithNull: IsExhaustive=True
// Union: IsExhaustive=False
// UnionWithNull: IsExhaustive=True
// UnsafeExpressionSyntax=1
```

Without the suppression, each experimental member is an error:

```csharp
// file: roslyn-experimental.cs
#:package Microsoft.CodeAnalysis.CSharp@5.12.0
#:property PublishAot=false
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;

var options = new CSharpCompilationOptions(OutputKind.ConsoleApplication);
Console.WriteLine(options.MemorySafetyRulesVersion);
Console.WriteLine(SyntaxKind.SafeKeyword);
Console.WriteLine(SyntaxKind.UnsafeExpression);
ISymbol? symbol = null;
Console.WriteLine(symbol?.RequiresUnsafeContext);
// Errors:
// RSEXPERIMENTAL006
```

The four bullets above, as one probe (checked 2026-12-11 on SDK `11.0.101`, Roslyn 5.12.0):

```csharp
// file: roslyn-metadata-traps.cs
#:package Microsoft.CodeAnalysis.CSharp@5.12.0
#:property PublishAot=false
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.Emit;

#pragma warning disable RSEXPERIMENTAL006
var tpaRefs = ((string)AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES")!)
    .Split(Path.PathSeparator)
    .Select(p => MetadataReference.CreateFromFile(p))
    .ToArray();

var dotnetRoot = Directory.GetParent(typeof(object).Assembly.Location)!.Parent!.Parent!.Parent!.FullName;
var refVersion = Directory.GetDirectories(Path.Combine(dotnetRoot, "packs", "Microsoft.NETCore.App.Ref"), "11.0.*")
    .OrderBy(p => p, StringComparer.Ordinal).Last();
var refPackRefs = Directory.GetFiles(Path.Combine(refVersion, "ref", "net11.0"), "*.dll")
    .Select(p => MetadataReference.CreateFromFile(p))
    .ToArray();

foreach (var (label, refs) in new[] { ("TPA", tpaRefs), ("RefPack", refPackRefs) })
{
    var c = CSharpCompilation.Create("m", [CSharpSyntaxTree.ParseText("class C {}", new CSharpParseOptions(LanguageVersion.Preview))],
        refs, new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
    var marshal = c.GetTypeByMetadataName("System.Runtime.InteropServices.Marshal")!;
    var copy = marshal.GetMembers("Copy").First();
    var free = marshal.GetMembers("FreeHGlobal").First();
    Console.WriteLine($"{label}: rules={marshal.ContainingModule.MemorySafetyRulesVersion} Copy={copy.RequiresUnsafeContext} FreeHGlobal={free.RequiresUnsafeContext}");
}
#pragma warning restore RSEXPERIMENTAL006

var parse = new CSharpParseOptions(LanguageVersion.CSharp15);
const string libSource = """
    using System.Collections.Generic;
    using System.Runtime.CompilerServices;

    public closed class Root<T>;
    public sealed class Marked<T> : Root<T>;
    public sealed class Extra<T> : Root<List<T>>;
    public static class ClosedUse { public static Root<int> A = null!; public static Root<List<int>> B = null!; }

    [Union]
    public closed class HybridLink : IUnion
    {
        public HybridLink(HybridLink next) => Value = next;
        public object? Value { get; }
    }
    public sealed class HybridLeaf(HybridLink next) : HybridLink(next);

    [Union] public partial struct PartialAutoGet : IUnion
    {
        public PartialAutoGet(int n) => Value = n;
        public partial object? Value { get; private set; }
    }
    public partial struct PartialAutoGet { public partial object? Value { get; private set => field = value; } }

    [Union] public struct AutoGetCustomSet : IUnion
    {
        public AutoGetCustomSet(int n) => Value = n;
        public object? Value { get; private set => field = value; }
    }

    [Union] public struct ComputedGetAutoSet : IUnion
    {
        public ComputedGetAutoSet(int n) => Value = n;
        public object? Value { get => field ?? 0; private set; }
    }

    public readonly union Declared(int, string);
    """;

var lib = CSharpCompilation.Create("MetaLib", [CSharpSyntaxTree.ParseText(libSource, parse)], tpaRefs,
    new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary, nullableContextOptions: NullableContextOptions.Enable));

var rootOpen = lib.GetTypeByMetadataName("Root`1")!;
var closedUse = lib.GetTypeByMetadataName("ClosedUse")!;
var rootInt = (INamedTypeSymbol)((IFieldSymbol)closedUse.GetMembers("A").Single()).Type;
var rootListInt = (INamedTypeSymbol)((IFieldSymbol)closedUse.GetMembers("B").Single()).Type;
foreach (var (label, sym) in new[] { ("Root<T>", rootOpen), ("Root<int>", rootInt), ("Root<List<int>>", rootListInt) })
{
    var info = sym.GetClosedDerivedTypeInfo(CancellationToken.None);
    Console.WriteLine($"{label}: complete={info.IsComplete} derived={string.Join(",", info.ClosedDerivedTypes.Select(t => t.Name))}");
}

var hybrid = lib.GetTypeByMetadataName("HybridLink")!;
Console.WriteLine($"HybridLink: IsClosed={hybrid.IsClosed} IsUnion={hybrid.IsUnion} cases={string.Join(",", hybrid.UnionCaseTypes.Select(t => t.Name))}");

using var ms = new MemoryStream();
lib.Emit(ms, options: new EmitOptions(metadataOnly: true, includePrivateMembers: false));
var user = CSharpCompilation.Create("MetaUser", [CSharpSyntaxTree.ParseText("class X;", parse)],
    [.. tpaRefs, MetadataReference.CreateFromImage(ms.ToArray())],
    new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));

foreach (var name in new[] { "PartialAutoGet", "AutoGetCustomSet", "ComputedGetAutoSet", "Declared" })
{
    var t = user.GetTypeByMetadataName(name)!;
    var p = t.GetMembers("Value").OfType<IPropertySymbol>().Single();
    var getCg = p.GetMethod!.GetAttributes().Any(a => a.AttributeClass?.Name == "CompilerGeneratedAttribute");
    var backing = t.GetMembers().OfType<IFieldSymbol>().Single(f => f.Name == "<Value>k__BackingField");
    Console.WriteLine($"{name}: getCompilerGenerated={getCg} assocNull={backing.AssociatedSymbol is null}");
}

var viaSource = CSharpCompilation.Create("MetaSourceUser", [CSharpSyntaxTree.ParseText("class X;", parse)],
    [.. tpaRefs, lib.ToMetadataReference()], new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
Console.WriteLine($"syntax refs: CompilationReference={viaSource.GetTypeByMetadataName("Declared")!.DeclaringSyntaxReferences.Length} image={user.GetTypeByMetadataName("Declared")!.DeclaringSyntaxReferences.Length}");
// Output:
// TPA: rules=Version1 Copy=False FreeHGlobal=False
// RefPack: rules=Version2 Copy=True FreeHGlobal=True
// Root<T>: complete=False derived=Marked
// Root<int>: complete=True derived=Marked
// Root<List<int>>: complete=True derived=Marked,Extra
// HybridLink: IsClosed=True IsUnion=True cases=HybridLink
// PartialAutoGet: getCompilerGenerated=False assocNull=True
// AutoGetCustomSet: getCompilerGenerated=True assocNull=True
// ComputedGetAutoSet: getCompilerGenerated=False assocNull=True
// Declared: getCompilerGenerated=True assocNull=True
// syntax refs: CompilationReference=1 image=0
```

## Gotchas

- For switch **expressions**, exhaustiveness is a warning (`CS8509`); treat it as an
  error where completeness matters. Void switch statements get no check. Returning or
  `out`/local-assigning switch statements over a union enforce reachability over every case
  plus `null` (`CS0161`/`CS0177`/`CS0165` unless `case null:` is present; see
  csharp-union-types).
- On a language version below 15 (for example the `net10.0` default), `union` isn't a
  keyword. You get parse errors `CS0106`/`CS1001`, not a "feature unavailable" message.
  On `net10.0` with `LangVersion=15`, unions fail with `CS0518` (`IUnion`) and `CS0656`
  (`UnionAttribute`), and `closed` fails with `CS0656` (`IsClosedTypeAttribute`), unless
  you add the polyfills from csharp-union-types. With them, the compiler fills
  `IsClosedTypeAttribute.DerivedTypes` and still reports a missing case with `CS8509`.
  Labeled jumps, which are syntax only, work there.
- `<UseRuntimeAsync>` has no effect on SDK `11.0.100` or `11.0.101`, `true` or `false`.
  Only `<Features>runtime-async=on</Features>` turns runtime async on; use the 3-line
  `[RuntimeAsyncMethodGeneration(false)]` local polyfill to opt a single method back out.
- With the updated memory-safety rules, .NET 11 marks `Marshal.Copy` and
  `Marshal.FreeHGlobal` requires-unsafe (`CS9362`), but not `Marshal.AllocHGlobal`. That is
  why Rider's own example wraps them in `unsafe` blocks.
- `&local` inside an async method warns `CS9123`. Top-level code that contains `await` is
  an async method, so keep pointer code out of it or in a separate method.
- `[ExtendedLayout]` structs (`CStruct` or `CUnion`) with a reference-type field, a nested
  `LayoutKind.Auto` struct (including `DateTime`), or a `ref struct` modifier compile with
  zero warnings and throw `TypeLoadException` the first time they are used.
- `Dictionary` collection expressions take `with(comparer)` with no elements. Spreads and
  `new("a", 1)` elements fail with `CS9215`, and `["a": 1]` dictionary elements are not
  C# 15 syntax (`CS1003`).
- Under step 2 of memory safety, `CS9392` on a layout field hides `CS9360` and `CS9362`
  in method bodies. Fix the fields first, then rebuild to see the rest.
- File-based apps default to NativeAOT analysis, so reflection such as
  `Assembly.GetTypes()` warns `IL2026`. The harness fails on that warning.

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
| CS9363 | Calling a member with a pointer in its signature outside an unsafe context (step 1) |
| CS9392 | Explicit- or extended-layout field marked neither `safe` nor `unsafe` (step 2) |
| CS9389 | `extern` method (such as `[DllImport]`) marked neither `safe` nor `unsafe` (step 2) |
| RSEXPERIMENTAL006 | Using an experimental memory-safety API from the Roslyn 5.12.0 packages |
| CS9360 | Dereferencing (`*p`, `p->m`, `p[i]`) or calling a function pointer outside an unsafe context, including the body of an `unsafe` member |
| CS8652 | `unsafe(expr)` without `LangVersion=preview` |
| CS0214 | Pointer declarations or `&x` outside `unsafe` without `LangVersion=preview` (the old rule) |
| CS9351 | `[StructLayout]` and `[ExtendedLayout]` on the same type |
| CS0592 | `[ExtendedLayout]` on a class. It is valid only on structs |
