# Known version evidence

Inspected on 2026-10-15. Snapshots that guide lookups, not limits for later releases; resolve the
current consumer with [version resolution](version-resolution.md).

| Framework / adapter | MTP with matching SDK | Package repository commit |
| --- | --- | --- |
| 4.4.1 | 2.4.1 | `9a14d19cb8ef1ec6a2aae81d4223a09190f96593` |
| 4.5.1 | 2.5.1 | `0bf77e3aedbf86f1fa16220bc951d3b52ba56763` |
| 4.5.3 | 2.5.3 | `0b1d8b5f7b2186835e2cf26292f3478f7cca087e` |

Hosting limits come from the
[package contract at the 4.5.1 commit](https://github.com/microsoft/testfx/blob/0bf77e3aedbf86f1fa16220bc951d3b52ba56763/src/Adapter/MSTest.Extensions.Hosting/PACKAGE.md).

Relevant 4.5.1 changes:

- `TestContext.Current` is experimental (`MSTESTEXP`); the matching adapter
  establishes it around execution wrappers. It is absent from the inspected
  4.4.1 package. An internal override can declare the experimental dependency
  without suppressing diagnostics. The class-composition sample checks its token
  against the context injected into each test invocation.

- `DataRowAttribute` and `TestDataRow<T>` gain `ArgumentsDisplayName`, retaining
  the method name. Full `DisplayName` overrides have precedence according to
  each type's contract. Dynamic labels need an updated adapter. Automatically
  generated names also escape control characters differently.
- Optional, independently versioned prerelease `MSTest.Extensions.Hosting`
  provides `AddMSTestTestClassInjection` with `MSTESTEXP`. The application owns
  the host/root provider; each invocation, data row and retry receives a scope.
  The inspected integration excludes source generation, Native AOT and
  browser/AOT execution. Recheck restrictions for later versions.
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

Checked on 15 November 2026. The configured public API files list the same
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
