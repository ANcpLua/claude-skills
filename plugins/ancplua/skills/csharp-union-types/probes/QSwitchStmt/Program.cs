#nullable enable
// Returning and assigning switch statements over a union enforce reachability over every case plus null
// (dotnet/roslyn 85265). Adding `case null:` (without `default:` or a trailing throw) satisfies reachability,
// runs safely in Release on SDK 11.0.101, and turns a newly added union case into a compile error.
// Build with -p:DefineConstants=NAME for the expected compile errors:
//   MISSING_NULL_RETURN (CS0161), MISSING_NULL_OUT (CS0177), MISSING_NULL_LOCAL (CS0165),
//   ADDED_CASE (CS0161, CS0177 and CS0165 from the `case null:` methods once StmtTimeout is a case).
// ADDED_CASE_CONTRAST adds StmtTimeout too but builds only the `default:`, trailing-throw and void
// switches: they compile with no diagnostic and route the new case to their fallback.
using System.Diagnostics;

StmtResult ok = new StmtOk(42);
StmtResult err = new StmtErr("boom");
StmtResult empty = default;

#if !ADDED_CASE_CONTRAST
Console.WriteLine($"WithCaseNull: {WithCaseNull(ok)}, {WithCaseNull(err)}, {WithCaseNull(empty)}");
AssignOut(ok, out var outOk);
AssignOut(empty, out var outEmpty);
Console.WriteLine($"AssignOut: {outOk}, {outEmpty}");
Console.WriteLine($"LocalAssign: {LocalAssign(ok)}, {LocalAssign(empty)}");
#endif
Console.WriteLine($"WithDefault: {WithDefault(ok)}");
Console.WriteLine($"WithTrailingThrow: {WithTrailingThrow(ok)}");
VoidSwitch(ok);
#if ADDED_CASE_CONTRAST
StmtResult timeout = new StmtTimeout(5);
Console.WriteLine($"added case: WithDefault={WithDefault(timeout)}");
try { WithTrailingThrow(timeout); } catch (UnreachableException) { Console.WriteLine("added case: WithTrailingThrow=UnreachableException"); }
VoidSwitch(timeout);
Console.WriteLine("added case: VoidSwitch printed nothing");
#endif

#if MISSING_NULL_RETURN
Console.WriteLine(MissingNullReturn(ok));
#endif
#if MISSING_NULL_OUT
MissingNullOut(ok, out _);
#endif
#if MISSING_NULL_LOCAL
Console.WriteLine(MissingNullLocal(ok));
#endif

#if !ADDED_CASE_CONTRAST
static string WithCaseNull(StmtResult r)
{
    switch (r)
    {
        case StmtOk s: return $"ok:{s.Value}";
        case StmtErr f: return $"err:{f.Message}";
        case null: return "empty";
    }
}

static void AssignOut(StmtResult r, out int value)
{
    switch (r)
    {
        case StmtOk s: value = s.Value; return;
        case StmtErr: value = -1; return;
        case null: value = 0; return;
    }
}

static string LocalAssign(StmtResult r)
{
    string msg;
    switch (r)
    {
        case StmtOk s: msg = $"ok:{s.Value}"; break;
        case StmtErr f: msg = $"err:{f.Message}"; break;
        case null: msg = "empty"; break;
    }
    return msg;
}
#endif

// Contrast: `default:`, a trailing throw, and a void switch all stay silent when StmtTimeout is added.
static string WithDefault(StmtResult r)
{
    switch (r)
    {
        case StmtOk s: return $"ok:{s.Value}";
        case StmtErr f: return $"err:{f.Message}";
        default: return "other";
    }
}

static string WithTrailingThrow(StmtResult r)
{
    switch (r)
    {
        case StmtOk s: return $"ok:{s.Value}";
        case StmtErr f: return $"err:{f.Message}";
    }
    throw new UnreachableException();
}

static void VoidSwitch(StmtResult r)
{
    switch (r)
    {
        case StmtOk s: Console.WriteLine($"void:{s.Value}"); break;
    }
}

#if MISSING_NULL_RETURN
#nullable disable
static string MissingNullReturn(StmtResult r)
{
    switch (r)
    {
        case StmtOk s: return $"ok:{s.Value}";
        case StmtErr f: return $"err:{f.Message}";
    }
}
#nullable restore
#endif

#if MISSING_NULL_OUT
static void MissingNullOut(StmtResult r, out int value)
{
    switch (r)
    {
        case StmtOk s: value = s.Value; return;
        case StmtErr: value = -1; return;
    }
}
#endif

#if MISSING_NULL_LOCAL
static string MissingNullLocal(StmtResult r)
{
    string msg;
    switch (r)
    {
        case StmtOk s: msg = $"ok:{s.Value}"; break;
        case StmtErr f: msg = $"err:{f.Message}"; break;
    }
    return msg;
}
#endif

public readonly record struct StmtOk(int Value);
public readonly record struct StmtErr(string Message);
public readonly record struct StmtTimeout(int Seconds);

#if ADDED_CASE || ADDED_CASE_CONTRAST
public readonly union StmtResult(StmtOk, StmtErr, StmtTimeout);
#else
public readonly union StmtResult(StmtOk, StmtErr);
#endif
