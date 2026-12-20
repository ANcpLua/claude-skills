# Data providers and scenarios

Use `[TestMethod]` with `[DataRow]` for compile-time constants and `[DynamicData]`
with a `public static` source (referenced via `nameof(...)`) for computed cases;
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
        => $"{methodInfo.Name}({((ReadCase)data![0]!).Name})";
}
```

- **Metadata via `TestDataRow<T>`:** To attach metadata from a custom
  `ITestDataSource`, wrap each `TestDataRow<T>` in a **single-element**
  `object?[]`; MSTest unwraps its value (tuples expand to multiple parameters)
  and applies the row metadata. `[DynamicData]` sources can return typed
  `TestDataRow<T>` instances directly.
- **`ArgumentsDisplayName` (4.5.1–4.5.3):** Labels only the argument portion
  while retaining the method name; a full `DisplayName` takes precedence.
  Duplicate `DisplayName` values on `[DataRow]`s trigger `MSTEST0087`, and
  setting both constant `DisplayName` and `ArgumentsDisplayName` on one row
  triggers `MSTEST0089`. Dynamic labels require a matching adapter; verify
  discovered names with `--list-tests`.
- **Repeatable, side-effect-free `GetData`:** MSTest may enumerate `GetData`
  during discovery and again during execution. Keep it deterministic and free of
  I/O, ambient clocks/randomness, live streams, mutable singletons, or async
  blocking; pass immutable descriptions and allocate/dispose resources inside
  the test or lifecycle hooks.
- **No Roslyn generator required:** Custom data providers run at runtime even
  when `EnableMSTestSourceGeneration` is enabled (check Native AOT reflection
  compatibility separately in [native verification](workflow-native-aot.md)).

Sources: [data-driven tests](https://learn.microsoft.com/en-us/dotnet/core/testing/unit-testing-mstest-writing-tests-data-driven)
and version-matched package symbols in [source routes](sources.md).
