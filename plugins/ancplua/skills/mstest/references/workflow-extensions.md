# MSTest extension design

Use the [opinionated native stack](native-stack.md) (MSTest.Sdk 4.5.3 / MTP
2.5.3, `Default` profile) for new extensions; for an existing consumer, resolve
its actual packages with [version resolution](version-resolution.md) and
[the API inspector](../scripts/inspect_mstest.py) first. Start with built-in
MSTest capabilities and add an extension when it removes repeated complexity or
expresses a reusable domain contract. For conceptual design without a target
consumer, explain the contract and what needs version-specific verification
without creating a throwaway project.

## Choose the extension point

| Need | MSTest mechanism | Reference |
| --- | --- | --- |
| Inline or computed cases | `[TestMethod]` with `[DataRow]` or `[DynamicData]` | [Data](data.md) |
| Reusable named scenario attribute | `Attribute, ITestDataSource` | [Data](data.md) |
| Independent input axes or custom value providers | `[CombinatorialData]`, `ICombinatorialValuesProvider` | [Modern examples](modern-apis.md#combinatorial-data-44) / [Data](data.md) |
| Repeated domain expectation | Extension method on `Assert`, called via `Assert.That` | [Assertions](assertions.md) |
| Policy around test invocation | `TestMethodAttribute.ExecuteAsync`; class-wide via `TestClassAttribute.GetTestMethodAttribute` | [Execution](execution.md) |
| Conditional execution or retry policy | Built-in conditions/`[Retry]`, then `ConditionBaseAttribute` or `RetryBaseAttribute` | [Execution](execution.md) |
| Per-test or shared resources, parallel locking, hosting | Lifecycle hooks, `TestContext`, `[ResourceLock]`, optional hosting | [Lifecycle](lifecycle.md) |
| Programmatic run selection | `ITestFilter` with one assembly-level `TestFilterProvider` | [Execution](execution.md) |
| Discovery, MTP host extensions, source generation / Native AOT | Existing runner, MTP builder APIs, `EnableMSTestSourceGeneration` | [Native verification](workflow-native-aot.md) |
| Review test quality or assertion strength | Scope review and trace observable outcomes | [Test review](workflow-test-review.md) |

## Implementation checklist

- **Immutable discovery, per-execution state:** Keep data descriptions
  immutable and allocate mutable resources per invocation. Discovery and data
  enumeration should not acquire live resources (optional hosting can bootstrap
  a root host during discovery; keep startup bounded and verify no invocation
  scopes are created).
- **Delegate execution and row expansion:** Wrap the supplied
  `TestMethodAttribute` rather than manually re-enumerating `[DataRow]`,
  collapsing row results, or calling `MethodInfo.Invoke` ([data](data.md),
  [execution](execution.md)).
- **Preserve failures and cancellation:** Keep required verification and
  cleanup failures visible even when an assertion already failed; flow native
  `TestContext` / `TestContext.Current` cancellation
  ([execution](execution.md#native-invocation-context-and-cancellation),
  [lifecycle](lifecycle.md)).
- **Scope experimental dependencies:** Acknowledge `MSTESTEXP` (or handwritten
  `TPEXP`) locally on the specific member/call site rather than disabling
  diagnostics project-wide; for SDK-generated bootstrap code that emits `TPEXP`
  (such as optional hosting), confine `<NoWarn>$(NoWarn);TPEXP</NoWarn>` to that
  project ([executable evidence](executable-evidence.md)). Keep class-level
  execution wrappers `internal` and let discovery read source navigation from
  the declared attribute ([execution](execution.md)).
- **Use the right layer:** An `ITestDataSource` runs at runtime and needs no
  Roslyn generator; an `Assert.That` extension is an ordinary C# extension
  method and needs no MTP plugin. Check consumer scope and boundaries in
  [test implementation](workflow-writing-tests.md) and
  [source routes](sources.md).

## Verification checklist

- Discover affected cases through the consumer's normal entrypoint (`--list-tests`
  / `--list-tests json`), verify row names and counts, and run focused cases.
- Exercise both acceptance and rejection: for custom assertions check
  `AssertFailedException`; for data providers check repeatable enumeration; for
  execution/filter/retry policies run a deliberately failing case in a separate
  process and check exit status, structured report, and preserved failure
  diagnostics.
- For runner policies, optional host scope disposal, or published
  source-generated / Native AOT consumers, use the packaged
  [capability verifier](executable-evidence.md) with explicit versions.
- Report the commands, discovered/executed cases, resolved versions, and
  unverified limits ([version notes](version-notes.md)).
