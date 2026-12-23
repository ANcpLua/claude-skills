# Runtime async

Same `async`/`await` syntax. With `runtime-async=on` in `Features` (`<UseRuntimeAsync>` has no effect, see
"Gotchas" in [SKILL.md](../SKILL.md)), the compiler emits no state machine for a method
that returns a `Task` or `ValueTask`, and the runtime suspends and resumes it, which gives shorter
live call stacks. `async void` methods and async iterators keep theirs.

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
