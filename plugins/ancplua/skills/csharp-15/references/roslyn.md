# Analyzer and tooling work (Roslyn 5.12.0)

SDK 11.0.100 compiles with Roslyn `5.12.0-1.26529.118` (`#error version` prints it).
The `Microsoft.CodeAnalysis.CSharp` 5.12.0 NuGet package, released 2026-11-13, has the
same API. Pin analyzers, generators and their tests to the compiler of the SDK that builds the
consumers, not to the newest package: an analyzer that references 5.13.0 compiles, but SDK
11.0.101 (compiler 5.12.0) skips it with warning CS9057 (probed 2026-12-22).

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
