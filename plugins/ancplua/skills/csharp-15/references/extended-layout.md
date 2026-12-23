# Extended layout attribute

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
