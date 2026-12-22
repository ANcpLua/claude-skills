# Known version evidence

4.4.1 and 4.5.1 inspected on 2026-10-15, later versions below. Snapshots that guide lookups, not limits for later releases; resolve the
current consumer with [version resolution](version-resolution.md).

| Framework / adapter | MTP with matching SDK | Package repository commit |
| --- | --- | --- |
| 4.4.1 | 2.4.1 | `9a14d19cb8ef1ec6a2aae81d4223a09190f96593` |
| 4.5.1 | 2.5.1 | `0bf77e3aedbf86f1fa16220bc951d3b52ba56763` |
| 4.5.3 | 2.5.3 | `0b1d8b5f7b2186835e2cf26292f3478f7cca087e` |

Relevant 4.5.1 changes:

- `TestContext.Current` is experimental (`MSTESTEXP`); the matching adapter
  establishes it around execution wrappers. It is absent from the inspected
  4.4.1 package. An internal override can declare the experimental dependency
  without suppressing diagnostics.

- `DataRowAttribute` and `TestDataRow<T>` gain `ArgumentsDisplayName`, retaining
  the method's display name ([display names](data.md#display-names)). Dynamic
  labels need an updated adapter. Automatically generated names also escape
  control characters differently.
- Optional, independently versioned prerelease `MSTest.Extensions.Hosting`
  provides `AddMSTestTestClassInjection` with `MSTESTEXP`. The application owns
  the host/root provider; each invocation, data row and retry receives a scope.
  The inspected integration excludes source generation, Native AOT and
  browser/AOT execution ([package contract](https://github.com/microsoft/testfx/blob/0bf77e3aedbf86f1fa16220bc951d3b52ba56763/src/Adapter/MSTest.Extensions.Hosting/PACKAGE.md)).
  Recheck restrictions for later versions.
- Built-in assertion diagnostics can be enabled with
  `CaptureAssertionFailureDiagnostics` /
  `mstest:execution:captureAssertionFailureDiagnostics`. Inspect this before
  implementing custom capture. Deferred attachment reporting and collection
  assertion behavior also have fixes despite unchanged signatures.
- Analyzer changes include hosting compatibility, duplicate data-row names and
  conflicting labels (`MSTEST0087`–`MSTEST0089`). Keep diagnostics enabled.
- MTP 2.5.1 adds optional hosting/configuration integration and experimental
  orchestration middleware. Middleware composes around one invocation, not a
  multi-run retry/shard operation. Resolve platform versions and `TPEXP`
  annotations separately from MSTest framework attributes.
- Windows UI automation and packaged-app APIs have optional dependencies and
  platform requirements; they are not defaults for a portable extension.

## 4.5.2 and 4.5.3

Checked on 15 November 2026. The `PublicAPI.Shipped.txt` and `PublicAPI.Unshipped.txt` files list the same
1,279 symbols as 4.5.1. MSTest.Sdk 4.5.3 only moves its defaults (MSTest 4.5.3,
MTP 2.5.3, `Microsoft.NET.Test.Sdk` 18.10.2 for `UseVSTest`) and drops the
unpackaged-WinUI `UseVSTest` error. Fixes that affect guidance here:

- Cancelled parallel or dependency-ordered runs await every scheduled worker, and
  global test cleanup still runs after a cancelled or timed-out test cleanup.
- `AddResultFile` copies stay readable after host shutdown in `MSTest-<id>` folders.
- Fixture-provider discovery reads metadata before loading dependencies (4.5.3);
  array `Type` data-row arguments work under Native AOT (4.5.2).
- MTP 2.5.2 aligns terminal verdicts with minimums that exclude skipped tests;
  2.5.3 moves the final `--retry-failed-tests` TRX to the results directory and
  keeps earlier attempts under `Retries`.

Sources: the upstream [framework](https://github.com/microsoft/testfx/blob/74be6a61c1324c7b4810841ba2716040b47230f4/docs/Changelog.md#4.5.3)
and [platform](https://github.com/microsoft/testfx/blob/74be6a61c1324c7b4810841ba2716040b47230f4/docs/Changelog-Platform.md#2.5.3)
changelogs (recorded on `main` after the release), the 4.5.3 tag diff and the
restored MSTest.Sdk 4.5.3 package.

## 5.0.0 and MTP 3.0.0 (not released)

Read on testfx `main` `d7fa78026`, 2026-12-22: versions 5.0.0 and 3.0.0, both
"Unreleased", nothing on NuGet. Until the consumer resolves 5.0, none of the new
APIs exist there; recheck this list against the released changelog.

What 4.5.3 tests can already stop using:

| Gone in 5.0 / 3.0 | Write today |
| --- | --- |
| `[DataTestMethod]` | `[TestMethod]`, also on each override: it is not inherited |
| `StringAssert`, `CollectionAssert` | `Assert.*` (upstream [migration table](https://github.com/microsoft/testfx/blob/main/docs/decisions/legacy-assertion-removal.md)) |
| .NET 8 and .NET 9 targets | `net10.0` or `net11.0` |
| `mstest:orderTestsByNameInClass` | `mstest:execution:orderTestsByNameInClass` |
| `--no-ansi`, `--no-progress` on the test application; `dotnet test` keeps its own | `--ansi off`, `--progress off` |
| `%p` in HangDump file names | `{pid}` |

New there: a trailing `CancellationToken` parameter that MSTest fills in,
`--partition 2/4` for CI jobs and `--shard-count 4` for local processes (not both),
`Assert.ContainsOnly`, `[ExpectedDuration]`, `--coverage-threshold-line`,
`MSTEST0090` to `MSTEST0094`. `MSTEST0094` reports a timeout whose test never
observes the cancellation token. The display-name rules above are unchanged.
