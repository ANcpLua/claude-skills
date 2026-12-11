#nullable enable
// Generated union storage, readonly, boxing cost, switch lowering and nested unions on SDK 11.0.100.
// Build with -p:DefineConstants=NESTED_SEE_THROUGH for the nested case expected not to compile.
using System.Reflection;
using System.Runtime.CompilerServices;

foreach (var type in new[] { typeof(PlainU), typeof(ReadonlyU) })
{
    var fields = type.GetFields(BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public)
        .Select(f => $"{f.FieldType.Name} {f.Name}{(f.IsInitOnly ? " initonly" : "")}");
    Console.WriteLine($"{type.Name}: valuetype={type.IsValueType} isReadOnly={type.IsDefined(typeof(IsReadOnlyAttribute))} " +
        $"[Union]={type.IsDefined(typeof(UnionAttribute))} IUnion={typeof(IUnion).IsAssignableFrom(type)} fields=[{string.Join(", ", fields)}]");
}

static long Bytes(Func<int> body) { body(); var b = GC.GetAllocatedBytesForCurrentThread(); body(); return GC.GetAllocatedBytesForCurrentThread() - b; }
Console.WriteLine($"convert 1000 record-struct cases: {Bytes(() => { var s = 0; for (var i = 0; i < 1000; i++) { Plan p = new Span1(TimeSpan.FromDays(i)); s += p is Span1 ? 1 : 0; } return s; })} bytes");
Plan[] plans = Enumerable.Range(0, 1000).Select(i => (Plan)new Span1(TimeSpan.FromDays(i))).ToArray();
Console.WriteLine($"match 1000 existing unions: {Bytes(() => { var s = 0; foreach (var p in plans) s += p switch { Span1 x => x.Time.Days, string => 0, null => -1 }; return s; })} bytes");
Console.WriteLine($"static readonly field 1000x: {Bytes(() => { var s = 0; for (var i = 0; i < 1000; i++) s += Plan.Cached is Span1 ? 1 : 0; return s; })} bytes");
Console.WriteLine($"expression-bodied property 1000x: {Bytes(() => { var s = 0; for (var i = 0; i < 1000; i++) s += Plan.Fresh is Span1 ? 1 : 0; return s; })} bytes");
Console.WriteLine($"int case 1000x: {Bytes(() => { var s = 0; for (var i = 0; i < 1000; i++) { PlainU p = i; s += p is int ? 1 : 0; } return s; })} bytes");
Console.WriteLine($"sizeof union={Unsafe.SizeOf<Plan>()}");

Counting c = 7;
Counting.Reset();
var r = c switch { int i when i > 100 => "big", int i => $"int {i}", string s => s, null => "none" };
Console.WriteLine($"TryGetValue switch => {r}: Value={Counting.ValueCalls} HasValue={Counting.HasValueCalls} TryGetValue(int)={Counting.TryIntCalls} TryGetValue(string)={Counting.TryStringCalls}");
CountingNoTry n = 7;
CountingNoTry.Reset();
r = n switch { int i when i > 100 => "big", int i => $"int {i}", string s => s, null => "none" };
Console.WriteLine($"Value-only switch => {r}: Value={CountingNoTry.ValueCalls}");

Outer outer = (Inner)new Leaf("x");
Console.WriteLine("nested: " + outer switch { Inner inner => "inner " + inner switch { Leaf l => l.Name, int i => "int", null => "empty inner" }, string s => s, null => "empty" });
#if NESTED_SEE_THROUGH
Outer chained = new Leaf("y");
#endif

Console.WriteLine("no-null-arm default: " + Describe(default));
PlainU strVal = "hi";
PlainU defVal = default;
Console.WriteLine($"default ToString: value='{strVal}' default='{defVal}' Value='{strVal.Value}'");
Console.WriteLine($"(object)u is IUnion={(object)strVal is IUnion}; boxed is string={(object)strVal is string}");
Console.WriteLine("boxed switch: " + ((object)strVal switch { string => "string", int => "int", _ => "no case arm" }));
#if DIRECT_IUNION_IS
Console.WriteLine(strVal is IUnion);
#endif
static string Describe(PlainU u) { try { return u switch { int => "int", string => "string" }; } catch (SwitchExpressionException e) { return e.GetType().Name; } }

public union PlainU(int, string);
public readonly union ReadonlyU(int, string);
public readonly record struct Span1(TimeSpan Time);
public readonly union Plan(Span1, string)
{
    public static readonly Plan Cached = new Span1(TimeSpan.Zero);
    public static Plan Fresh => new Span1(TimeSpan.Zero);
}
public sealed record Leaf(string Name);
public readonly union Inner(Leaf, int);
public readonly union Outer(Inner, string);

[Union]
public readonly struct Counting : IUnion
{
    public static int ValueCalls, HasValueCalls, TryIntCalls, TryStringCalls;
    public static void Reset() => ValueCalls = HasValueCalls = TryIntCalls = TryStringCalls = 0;
    private readonly object? _value;
    public Counting(int value) => _value = value;
    public Counting(string? value) => _value = value;
    public object? Value { get { ValueCalls++; return _value; } }
    public bool HasValue { get { HasValueCalls++; return _value is not null; } }
    public bool TryGetValue(out int value) { TryIntCalls++; if (_value is int i) { value = i; return true; } value = 0; return false; }
    public bool TryGetValue(out string value) { TryStringCalls++; if (_value is string s) { value = s; return true; } value = ""; return false; }
}

[Union]
public readonly struct CountingNoTry : IUnion
{
    public static int ValueCalls;
    public static void Reset() => ValueCalls = 0;
    private readonly object? _value;
    public CountingNoTry(int value) => _value = value;
    public CountingNoTry(string? value) => _value = value;
    public object? Value { get { ValueCalls++; return _value; } }
}
