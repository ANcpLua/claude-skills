# Data providers and scenarios

Use `[TestMethod]` with `[DataRow]` for compile-time constants and `[DynamicData]`
with a `public static` source (referenced via `nameof(...)`; `internal` works in the same
assembly) for computed cases;
typed tuples keep the source typed, and `TestDataRow<T>` adds display names,
categories, and ignore reasons. Avoid obsolete `[DataTestMethod]` in new code.
For `[CombinatorialData]` and built-in value attributes, see
[modern examples](modern-apis.md#combinatorial-data-44); implement
`ICombinatorialValuesProvider.GetValues(ParameterInfo)` (returning `object?[]`,
one provider per parameter, introduced in 4.4 and checked through 4.5.3) when a
custom parameter value source is needed.

## Row expansion and folding pitfalls

Let MSTest own row expansion, selection, and reporting. Execution wrappers
should delegate to the original `TestMethodAttribute` rather than re-enumerating
`DataRowAttribute` instances, looping manually, or calling `MethodInfo.Invoke`
([execution](execution.md)). Preserve every row's arguments, display metadata,
source location, cancellation, lifecycle hooks, and result object. When
`TestDataSourceOptionsAttribute` or discovery settings fold rows, inspect the
resolved unfolding contract before assuming one execution call equals one row,
and verify behavior through the consuming runner.

## Display names

| On the row | Reported name of `Row` |
| --- | --- |
| nothing | `Row (3)` |
| `ArgumentsDisplayName = "one"` | `Row (one)`; with `[TestMethod(DisplayName = "Nice name")]`: `Nice name (one)` |
| `DisplayName = "replaced"` | `replaced`, the method is gone |

Default to `ArgumentsDisplayName` on `[DataRow]` and `TestDataRow<T>`; use
`DisplayName` only to replace the whole name on purpose. The label hides the
argument values, so put the deciding value into it when the assertion compares
only `bool`s. When renaming rows, search the repository for the old names first:
filters, CI selections and recorded test names can depend on them.

- With both set, `DisplayName` wins. On `[DataRow]` a blank one counts as unset;
  on `TestDataRow<T>` any non-null one wins, blank included.
- `MSTEST0087` compares only `DisplayName`: two rows with the same
  `ArgumentsDisplayName` stay unreported, also on `main` of 2026-12-22.
- `MSTEST0014`, `MSTEST0087` and `MSTEST0089` look at `[DataRow]` itself, not at
  attributes derived from it (`MSTEST0089` also at `new TestDataRow<T> { … }` with
  constant names). `MSTEST0018` checks the `[DynamicData]` source, not whether the
  tuple's element types fit the method's parameters; that fails at run time.

Read in testfx `v4.5.3`; the names ran on MSTest 4.5.3 as Native AOT (2026-12-22).

## Custom `ITestDataSource`

Use a custom attribute when the same scenario set spans multiple test classes.
`ITestDataSource` is synchronous in checked versions 4.4.1–4.5.3:

```csharp
using System.Reflection;
using Microsoft.VisualStudio.TestTools.UnitTesting;

public sealed record ReadCase(string Name, int ChunkSize);

[AttributeUsage(AttributeTargets.Method, AllowMultiple = false)]
public sealed class ReadCasesAttribute : Attribute, ITestDataSource
{
    public IEnumerable<object?[]> GetData(MethodInfo methodInfo)
    {
        yield return [new ReadCase("single-byte", 1)];
        yield return [new ReadCase("fragmented", 3)];
    }

    public string GetDisplayName(MethodInfo methodInfo, object?[]? data)
        => $"{methodInfo.Name} ({((ReadCase)data![0]!).Name})";
}
```

- **Metadata via `TestDataRow<T>`:** To attach metadata from a custom
  `ITestDataSource`, wrap each `TestDataRow<T>` in a **single-element**
  `object?[]`; MSTest unwraps its value (tuples expand to multiple parameters)
  and applies the row metadata. `[DynamicData]` sources can return typed
  `TestDataRow<T>` instances directly.
- **Repeatable, side-effect-free `GetData`:** MSTest may enumerate `GetData`
  during discovery and again during execution. Keep it deterministic and free of
  I/O, ambient clocks/randomness, live streams, mutable singletons, or async
  blocking; pass immutable descriptions and allocate/dispose resources inside
  the test or lifecycle hooks.
- **No Roslyn generator required:** Custom data providers run at runtime even
  when `EnableMSTestSourceGeneration` is enabled. Declare the attribute `public`,
  or `internal` in the test project itself: any other falls back to reflection
  ([native verification](workflow-native-aot.md#what-the-generator-reaches)).

Sources: [data-driven tests](https://learn.microsoft.com/en-us/dotnet/core/testing/unit-testing-mstest-writing-tests-data-driven)
and version-matched package symbols in [source routes](sources.md).
