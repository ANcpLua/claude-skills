# Version and source evidence

Release baseline: `v4.5.1`, commit `0bf77e3aedbf86f1fa16220bc951d3b52ba56763`, checked 2026-10-27.
The `Assert` class is the same in 4.5.1, 4.5.2 and 4.5.3, method bodies included: `ilspycmd` prints
identical source for the three `lib/net9.0` assemblies (compared 2026-12-22).

## Which release has what

| API or behavior | Direct source comparison |
| --- | --- |
| AreEqual, HasCount, IsEmpty, IsNotEmpty, ContainsSingle, expression That | Already present in checked 4.2.3; this is not a claim about their first-ever release |
| AreSequenceEqual, SequenceOrder, deep AreEquivalent, AreNotEquivalent | Present in 4.3.0; absent from the checked 4.2.3 assertion surface |
| Span/Memory overloads of the graph and sequence assertions | Present in 4.4.0, not in the checked 4.3.0 surface |
| RUC/RDC on every AreEquivalent/AreNotEquivalent overload | Present in 4.5.1; absent in checked 4.4.1 sources |
| RDC on expression That | Present in checked 4.3.0, 4.4.1 and 4.5.1; absent in checked 4.2.3 source |

## Primary sources

- [4.5.1 release](https://github.com/microsoft/testfx/releases/tag/v4.5.1)
- [4.5.1 assertion directory](https://github.com/microsoft/testfx/tree/v4.5.1/src/TestFramework/TestFramework/Assertions)
- [AreEqual implementation](https://github.com/microsoft/testfx/blob/v4.5.1/src/TestFramework/TestFramework/Assertions/Assert.AreEqual.cs)
- [Sequence equality implementation](https://github.com/microsoft/testfx/blob/v4.5.1/src/TestFramework/TestFramework/Assertions/Assert.SequenceEqual.Implementation.cs)
- [AreEquivalent contract and annotations](https://github.com/microsoft/testfx/blob/v4.5.1/src/TestFramework/TestFramework/Assertions/Assert.AreEquivalent.cs)
- [Equivalence comparer: static type and IEquatable](https://github.com/microsoft/testfx/blob/v4.5.1/src/TestFramework/TestFramework/Assertions/Assert.AreEquivalent.Comparer.cs)
- [ContainsSingle overloads](https://github.com/microsoft/testfx/blob/v4.5.1/src/TestFramework/TestFramework/Assertions/Assert.ContainsSingle.cs)
- [Expression That](https://github.com/microsoft/testfx/blob/v4.5.1/src/TestFramework/TestFramework/Assertions/Assert.That.cs)
- [That singleton property](https://github.com/microsoft/testfx/blob/v4.5.1/src/TestFramework/TestFramework/Assertions/Assert.cs)
- [4.2.3 assertion directory](https://github.com/microsoft/testfx/tree/v4.2.3/src/TestFramework/TestFramework/Assertions)
- [4.3.0 assertion directory](https://github.com/microsoft/testfx/tree/v4.3.0/src/TestFramework/TestFramework/Assertions)
- [4.4.0 assertion directory](https://github.com/microsoft/testfx/tree/v4.4.0/src/TestFramework/TestFramework/Assertions)

## 4.5.3, read again on 2026-12-23

`ref api MSTest.TestFramework 4.5.3` (RefTrace 0.25.0) lists `AreEqual(long, long, long delta)`,
`AreNotSequenceEqual`, `DoesNotContainAll`, `Scope()` marked `[experimental MSTESTEXP]`, and
`AssertFailedException.ExpectedText` and `ActualText`. In the `lib/net9.0` assembly, decompiled with
`ilspycmd`, `AreNotEqual` checks a negative or NaN delta for `double` and `float` and has no such check for
`decimal` and `long`; `DoesNotContainAll` passes when at least one item is
missing or occurs fewer times than asked for. In the package
`MSTest.Analyzers` 4.5.3, `globalconfigs/mstest-recommended.globalconfig` sets MSTEST0058 to `warning` and
`mstest-default.globalconfig` to `suggestion`.

Run as tests on SDK 11.0.101 the same day, all green: `AreNotEqual(1m, 1m, -0.1m)` and
`AreNotEqual(1L, 1L, -1L)` pass, the same call with `double` or `float` and `AreEqual` with `decimal` or `long`
throw `ArgumentOutOfRangeException`, `DoesNotContainAll` passes with one item missing, and `AreNotSequenceEqual`
of two orders passes, but fails with `SequenceOrder.InAnyOrder`; `ContainsAll([1, 1], [1])` fails and
`DoesNotContainAll([1, 1], [1])` passes; a scope with one failure throws that failure, one with two throws an
`AssertFailedException` whose inner exception is an `AggregateException` of two and whose `ExpectedText` and
`ActualText` are null, as they are for `Assert.Fail`.

## 4.5.3 recheck

Checked 2026-11-28 with .NET SDK 11.0.100 (GA) against the restored packages:

- nuget.org lists MSTest 4.5.3 and Microsoft.Testing.Platform 2.5.3, published
  2026-11-11, as the newest stable versions.
- `ref assembly` (RefTrace 0.12.1) prints the same `Assert` members for
  `MSTest.TestFramework/4.5.2/lib/net9.0` and `4.5.3/lib/net9.0`. Only the identity
  differs: version `4.5.3.0`, informational version
  `4.5.3+0b1d8b5f7b2186835e2cf26292f3478f7cca087e`, MVID
  `8f951b3b-bc1a-4a8e-bf50-a078c6ca1c29`. The listing includes
  `IsExactInstanceOfType`, `IsNotExactInstanceOfType`, `IsGreaterThanOrEqualTo`,
  `IsLessThanOrEqualTo` and `IsNegative`, which SKILL.md recommends.
- `scripts/verify_examples.py` with the 4.5.3 pins and the examples project in
  `MSTestAnalysisMode` `Recommended` with warnings as errors: 18 managed examples
  passed, none failed or skipped; the typed sample passed AOT analysis; the negative
  probe produced exactly the expected IL2026 and IL3050 diagnostics. No NativeAOT
  binary was published or executed.
- A separate 54-test suite on the same SDK confirmed the tolerance overloads, the
  NaN and infinity behavior with a delta, `ArgumentOutOfRangeException` for a
  negative or NaN delta, `ArgumentNullException` from `HasCount` and `IsEmpty` on a
  null collection, and the MSTEST0025 report on a passing `ignoreCase: true` comparison.
