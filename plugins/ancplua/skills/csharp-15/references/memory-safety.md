# Memory-safety redesign (preview)

`unsafe` now marks the operations that touch memory, not the pointer types. The
preview has two steps.

**Step 1: relaxations** (`LangVersion=preview`; `AllowUnsafeBlocks` only for an unsafe
context, see "Settings per feature" in [SKILL.md](../SKILL.md)). Declaring pointers, `&x`, `fixed`, `stackalloc` to a pointer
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
doc tag; the compiler does not require it. Step 2 also ends a check of step 1: a pointer in a
signature no longer asks for an unsafe context by itself (`CS9363`, except for a member of an
assembly built without the new rules), so mark your own pointer-taking members `unsafe` when you
turn it on, or safe code can call them without a word.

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

A layout field without `safe` or `unsafe` hides the step-2 errors in method bodies (`CS9360`, `CS9362`). This file also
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
