# Execution attributes and policies

## Wrap the framework invocation

For the async invocation API checked in 4.4.1–4.5.3, derive from
`TestMethodAttribute` and override
`Task<TestResult[]> ExecuteAsync(ITestMethod testMethod)`. When the attribute
is declared directly on a test method, expose optional `[CallerFilePath]` /
`[CallerLineNumber]` constructor parameters and forward them to `base(...)` so
the compiler records the declaration site for discovery. Delegate to
`await base.ExecuteAsync(testMethod)` in a method-level wrapper (`ITestMethod.InvokeAsync`
is for a deliberately distinct executor); avoid invoking `MethodInfo` directly,
which bypasses MSTest's invocation pipeline.

For class-wide behavior, override
`TestClassAttribute.GetTestMethodAttribute(TestMethodAttribute)` and compose
around the supplied `original` attribute so method-level semantics survive.
Use `[TestInitialize]`/`[TestCleanup]` for resource lifetime and keep
invocation-local state out of attribute fields. Use built-in STA attributes
when needed instead of inventing a custom synchronization context.

**Result and failure preservation:** An assertion failure can arrive inside a
returned `TestResult` rather than throwing out of `await`; a `try/catch` alone
misses failed tests. Inspect every element of the returned `TestResult[]`
(do not check only `results[^1]`, and preserve an empty array without indexing
it). Retain every result's outcome, exception, attachments, duration, and
identity. When required post-execution verification or cleanup also fails, keep
an existing assertion exception as the primary failure (attaching infrastructure
diagnostics) and mark an otherwise passing result failed; do not let a throwing
`finally` replace the test exception. Contain failures from optional best-effort
diagnostics (`LogOutput`) so they cannot mask a test failure. Check built-in
`captureAssertionFailureDiagnostics` before writing a custom capture wrapper
([version notes](version-notes.md)).

### Source navigation belongs to discovery

In the inspected adapter (4.5.1–4.5.3), discovery (`TypeEnumerator`) reads
source file and line from the **original declared attribute**; MTP exposes that
location on the discovered node. A class-level wrapper returned by
`GetTestMethodAttribute` is created later for execution and does not control
IDE navigation:

```csharp
public override TestMethodAttribute GetTestMethodAttribute(TestMethodAttribute original)
    => new ExecutionWrapperAttribute(original);
```

Do not copy `original.DeclaringFilePath` / `original.DeclaringLineNumber` into
that factory call or add a ReSharper `ExplicitCallerInfoArgument` suppression
solely for navigation (verified in
[mstest-architecture-prototype commit 3d4acd2](https://github.com/ANcpLua/mstest-architecture-prototype/commit/3d4acd28d28385455cde31b3d119d6b4f3a4ff04)).
Verify navigation through real runner JSON discovery (`--list-tests json`),
comparing `location.file`, `lineStart`, and `lineEnd` against the original
method attribute.

## Native invocation context and cancellation

MSTest 4.5.1–4.5.3 exposes experimental `TestContext.Current` (`MSTESTEXP`),
established by the matching adapter around custom method executors (absent in
4.4.1). Resolve both framework and adapter before relying on it; outside a
native invocation it can be `null`.

```csharp
[Experimental("MSTESTEXP")]
public override async Task<TestResult[]> ExecuteAsync(ITestMethod method)
{
    var context = TestContext.Current
        ?? throw new InvalidOperationException(MissingInvocationContext);
    context.CancellationToken.ThrowIfCancellationRequested();
    return await original.ExecuteAsync(method);
}
```

Here `original` is the supplied `TestMethodAttribute` and
`MissingInvocationContext` is an owned diagnostic string constant. Keep the
concrete wrapper `internal` so consumers do not inherit the experimental
attribute requirement. Import `System.Diagnostics.CodeAnalysis`; declaring
`[Experimental("MSTESTEXP")]` on the internal override acknowledges the
dependency locally without a warning suppression. Flow
`context.CancellationToken` through owned startup and waits instead of storing
`TestContext` in static state, reading private adapter fields, or silently
falling back to `CancellationToken.None`. Give cleanup a bounded chance to join
resources after cancellation.

## Conditions

Prefer built-in condition attributes (`[OSCondition]`, `[ArchitectureCondition]`,
`[CICondition]`, `[ExecutableCondition]`) first. For a custom condition, derive
from `ConditionBaseAttribute`, pass `ConditionMode` to `base(...)`, and
implement `GroupName` and `IsConditionMet`. Return the raw predicate without
applying `Mode` (MSTest handles include vs. exclude). Conditions sharing one
`GroupName` are ORed; distinct groups are ANDed. Keep evaluation cheap and
deterministic with a clear `IgnoreMessage`, and verify both skip and run paths.

## Retry policies

Prefer built-in `[Retry]` before writing a custom policy.
`RetryBaseAttribute.ExecuteAsync`, `RetryContext`, and `RetryResult` are
experimental (`MSTESTEXP`, checked 4.5.1–4.5.3); acknowledge locally when used.
Override `protected override Task<RetryResult> ExecuteAsync(RetryContext retryContext)`,
call `retryContext.ExecuteTaskGetter()` for each retry, and pass every returned
array to `RetryResult.AddResult`, returning at least one retry attempt (the
runner already executed the initial attempt).

Inspect all results in an attempt; keep failed, timed-out, inconclusive, and
cancelled outcomes distinct, and do not retry a cancelled operation
indefinitely or turn its failure into a skip. Preserve `AllResults` rather than
fabricating success. Process-level `--retry-failed-tests` multiplies
attribute-level retries; disable both when measuring flakiness.

## Programmatic filtering

Register one assembly-level `TestFilterProvider<T>` (modern .NET; non-generic
`TestFilterProvider(typeof(T))` on .NET Framework; `MSTEST0081`, experimental
`MSTESTEXP`, checked 4.4.1–4.5.3) pointing to a concrete `ITestFilter` with a
public parameterless constructor. Implement `Filter(TestFilterContext)` to
return `TestFilterResult.Run`, `.Skip(reason)` (reported), or `.Drop` (omitted
from results). Filtering runs after CLI selection and before test-class
initialization, and can be invoked concurrently, so keep filter state
thread-safe. A throwing filter produces a test error rather than a skip. Verify
run/skip/drop and malformed registration through the real runner rather than
only calling `Filter` directly.

Sources: [execution control](https://learn.microsoft.com/en-us/dotnet/core/testing/unit-testing-mstest-writing-tests-controlling-execution),
[SDK](https://learn.microsoft.com/en-us/dotnet/core/testing/unit-testing-mstest-sdk),
version-matched types in [source routes](sources.md), and the packaged
[runner evidence](executable-evidence.md).
